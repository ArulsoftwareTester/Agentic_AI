
export type FieldConfig={
    name: string;
    label: string;
    type: 'text' | 'select' | 'radio' | 'number' | 'password' | 'checkbox' | 'import' | 'selectMultiple' | 'input' | 'groupTitle';
    placeholder?: string;
    rules?: any[];
    options?: { label: string; value: string | number }[];
    customRender?: React.ReactNode;
}